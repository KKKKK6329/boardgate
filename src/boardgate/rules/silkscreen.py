"""模块① 丝印医生（离线几何/统计部分）。

已实现：字号/线宽离群、位号隐藏、文字互压（旋转矩形近似）。
待探针定版：FontSize 单位与字宽系数（P3）、本体包围盒来源（P4）、
压焊盘判定（需焊盘矩形，数据结构已备，判定函数已写，待真实数据校准）。
文字占位用旋转矩形近似：宽 = 字号 * 0.6 * 字符数，高 = 字号。
系数 0.6 为推测值，探针 P3 用 BBox 标定后改。
"""
from __future__ import annotations

import math
import statistics
from collections import Counter

from ..core.models import BoardData, Finding, Severity, SilkText

CHAR_WIDTH_RATIO = 0.6  # 推测，待 P3 标定


def text_corners(t: SilkText) -> list[tuple[float, float]]:
    """文字旋转矩形四角（锚点按左下角近似，待 P3 确认 AlignMode 语义）。"""
    w = t.font_size * CHAR_WIDTH_RATIO * max(len(t.text), 1)
    h = t.font_size
    rad = math.radians(t.rotation)
    cosr, sinr = math.cos(rad), math.sin(rad)
    pts = []
    for dx, dy in [(0, 0), (w, 0), (w, h), (0, h)]:
        pts.append((t.x + dx * cosr - dy * sinr, t.y + dx * sinr + dy * cosr))
    return pts


def _rects_overlap(a: list[tuple[float, float]],
                   b: list[tuple[float, float]]) -> bool:
    """分离轴定理判两凸四边形相交。"""
    def axes(pts):
        for i in range(len(pts)):
            x1, y1 = pts[i]
            x2, y2 = pts[(i + 1) % len(pts)]
            yield (-(y2 - y1), x2 - x1)
    for ax, ay in list(axes(a)) + list(axes(b)):
        if ax == 0 and ay == 0:
            continue
        pa = [x * ax + y * ay for x, y in a]
        pb = [x * ax + y * ay for x, y in b]
        if max(pa) < min(pb) or max(pb) < min(pa):
            return False
    return True


def check_font_consistency(texts: list[SilkText]) -> list[Finding]:
    """位号字号/线宽离群：以众数为主流规格，偏离者逐个列出。"""
    findings: list[Finding] = []
    designators = [t for t in texts if t.kind == "designator" and t.visible]
    if len(designators) < 4:
        return findings
    for attr, label, rule in [("font_size", "字号", "SILK-FONT-SIZE"),
                              ("line_width", "线宽", "SILK-LINE-WIDTH")]:
        values = [getattr(t, attr) for t in designators if getattr(t, attr) > 0]
        if len(values) < 4:
            continue
        mode_val, mode_count = Counter(values).most_common(1)[0]
        if mode_count < len(values) * 0.5:
            continue  # 没有主流规格，不硬判（可能整板混排，另行提示）
        outliers = [t for t in designators
                    if getattr(t, attr) > 0 and getattr(t, attr) != mode_val]
        for t in outliers:
            findings.append(Finding(
                rule_id=rule,
                severity=Severity.SHOULD_FIX,
                title=f"{t.parent_designator or t.text} 位号{label}不统一",
                detail=(f"{label}={getattr(t, attr)}，全板主流为 {mode_val}"
                        f"（{mode_count}/{len(values)} 个位号）。"),
                designators=[t.parent_designator] if t.parent_designator else [],
                location={"x": t.x, "y": t.y},
                suggestion=f"一键统一{label}为 {mode_val}（确认后回写）。",
                evidence={attr: getattr(t, attr), "mode": mode_val},
            ))
    return findings


def check_hidden_designators(texts: list[SilkText]) -> list[Finding]:
    return [Finding(
        rule_id="SILK-HIDDEN",
        severity=Severity.NOTE,
        title=f"{t.parent_designator or t.text} 位号被隐藏",
        detail="位号属性不可见，投板后板上找不到这个位号，焊接调试不便。",
        designators=[t.parent_designator] if t.parent_designator else [],
        location={"x": t.x, "y": t.y},
    ) for t in texts if t.kind == "designator" and not t.visible]


def check_text_overlap(texts: list[SilkText]) -> list[Finding]:
    """同层可见文字互压（旋转矩形近似）。"""
    findings: list[Finding] = []
    visible = [t for t in texts if t.visible and t.font_size > 0 and t.text]
    corners = {id(t): text_corners(t) for t in visible}
    for i, a in enumerate(visible):
        for b in visible[i + 1:]:
            if a.layer != b.layer:
                continue
            if _rects_overlap(corners[id(a)], corners[id(b)]):
                findings.append(Finding(
                    rule_id="SILK-TEXT-OVERLAP",
                    severity=Severity.SHOULD_FIX,
                    title=f"丝印互压：{a.text} 与 {b.text}",
                    detail="两处丝印文字重叠，投板后互相遮挡看不清（近似判定，请目视确认）。",
                    designators=[d for d in (a.parent_designator,
                                             b.parent_designator) if d],
                    location={"x": a.x, "y": a.y},
                    suggestion="挪开其中一处到空位（确认后回写）。",
                ))
    return findings


def check_board_silkscreen(board: BoardData) -> list[Finding]:
    return (check_font_consistency(board.silk_texts)
            + check_hidden_designators(board.silk_texts)
            + check_text_overlap(board.silk_texts))

"""公开规范规则包 R1/R3（P1，2026-12-24 落地）。

把公开设计规范/通用实践里靠人自觉的那部分做成可执行规则，
每条标注出处，只用厂商公开指南与通用实践的原则、用自己的话写，
不引用任何厂商内部规范文件。

R1 对外接口丝印缺失：连接器/端子/排针旁只有位号、没有功能名
   （UART、USB、DC IN 之类），装配/调试/维修时认不出接口身份。
R3 电源入口标记：DC 座/接线端子等电源入口旁无电压值、无 +/- 极性，
   上电接反/接错电压的风险靠人记性兜底。

判定口径（宁可漏报不可误报）：
- 接口身份只认确定信号：位号前缀 J/P/CN/XS，或描述/封装/型号含
  连接器关键词；认不出的不查。
- 「附近有标记」= 同面丝印自由文本在器件中心 NEAR_MIL 内，且文本
  不是位号/值属性、含字母或 +/-/电压字样。距离是启发式，
  报告里写明最近文本与距离，低置信只出建议级。
- 建议文案由所连网络名推断（TX/RX->UART、USB、电压网络->DC IN），
  推不出就只说「补功能名」，不编。
"""
from __future__ import annotations

import math
import re

from ..core.models import BoardData, Component, Finding, Severity, SilkText

NEAR_MIL = 500.0  # 标记与器件中心距离阈值（mil，启发式）

_CONNECTOR_PREFIXES = ("J", "P", "CN", "XS", "CON")
_CONNECTOR_KEYWORDS = (
    "连接器", "排针", "排母", "端子", "接插件", "插座", "插头", "座子",
    "usb", "type-c", "type_c", "dc座", "dc 座", "header", "terminal",
    "connector", "socket", "jack", "rj45", "hdmi", "排线",
)
_POWER_KEYWORDS = ("dc座", "dc 座", "电源", "接线端子", "dc jack",
                   "power jack", "barrel")
_VOLTAGE_NET_RE = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)\s*V(?![A-Za-z])",
                             re.IGNORECASE)
_POWER_NET_RE = re.compile(r"^(VIN|V_IN|DC_IN|DCIN|VBUS|VCC_IN|PWR|POWER)",
                           re.IGNORECASE)
_SOURCE_R1 = "公开设计规范通用原则：对外接口应在丝印标明功能（厂商公开设计指南/IPC 丝印原则公开解读）"
_SOURCE_R3 = "公开设计规范通用原则：电源入口应标明电压与极性（厂商公开设计指南通用实践）"


def _is_connector(comp: Component) -> bool:
    m = re.match(r"^([A-Za-z]+)", comp.designator or "")
    prefix = m.group(1).upper() if m else ""
    if prefix in _CONNECTOR_PREFIXES:
        return True
    text = f"{comp.description} {comp.footprint} {comp.name} " \
           f"{comp.manufacturer_part}".lower()
    return any(k in text for k in _CONNECTOR_KEYWORDS)


def _silk_layer(comp: Component) -> int:
    return 3 if comp.layer == 1 else 4


def _text_center(t: SilkText) -> tuple[float, float]:
    if t.bbox:
        return ((t.bbox["minX"] + t.bbox["maxX"]) / 2,
                (t.bbox["minY"] + t.bbox["maxY"]) / 2)
    return (t.x, t.y)


def _nearby_free_texts(board: BoardData, comp: Component) -> list[tuple[float, SilkText]]:
    out = []
    for t in board.silk_texts:
        if t.kind != "string" or not t.visible:
            continue
        if t.layer != _silk_layer(comp):
            continue
        if not t.text.strip():
            continue
        cx, cy = _text_center(t)
        dist = math.hypot(cx - comp.x, cy - comp.y)
        if dist <= NEAR_MIL:
            out.append((dist, t))
    return sorted(out, key=lambda p: p[0])


def _nets(comp: Component) -> list[str]:
    return sorted({p.net for p in comp.pads if p.net})


def _suggest_label(comp: Component) -> str:
    nets = " ".join(_nets(comp)).upper()
    text = f"{comp.description} {comp.footprint} {comp.name}".upper()
    if "USB" in nets or "USB" in text:
        return "USB"
    if re.search(r"\b(TX|RX|TXD|RXD)\b|_TX|_RX|TX_|RX_", nets):
        return "UART"
    if "SWD" in nets:
        return "SWD"
    if "I2C" in nets or "SCL" in nets:
        return "I2C"
    m = _VOLTAGE_NET_RE.search(nets)
    if m:
        return f"DC {m.group(1)}V"
    return ""


def _power_voltage(comp: Component) -> str:
    """电源入口电压（网络名/描述能明确读出的），读不出返回空。"""
    for net in _nets(comp):
        m = _VOLTAGE_NET_RE.search(net)
        if m:
            return f"{m.group(1)}V"
    m = _VOLTAGE_NET_RE.search(comp.description or "")
    return f"{m.group(1)}V" if m else ""


def _is_power_entry(comp: Component) -> bool:
    text = f"{comp.description} {comp.footprint} {comp.name}".lower()
    if any(k in text for k in _POWER_KEYWORDS):
        return True
    return any(_POWER_NET_RE.search(n) for n in _nets(comp))


def check_board_spec_r1_r3(board: BoardData) -> list[Finding]:
    findings: list[Finding] = []
    for comp in board.components:
        if not _is_connector(comp):
            continue
        nearby = _nearby_free_texts(board, comp)
        # 有字母的功能名文本（纯数字/符号不算功能名）
        named = [(d, t) for d, t in nearby if re.search(r"[A-Za-z一-鿿]", t.text)]
        nets = _nets(comp)
        if not named:
            label = _suggest_label(comp)
            findings.append(Finding(
                rule_id="SPEC-R1-IFACE-LABEL",
                severity=Severity.SHOULD_FIX,
                title=f"{comp.designator} 对外接口旁无功能丝印",
                detail=(f"连接器 {comp.designator}"
                        f"（{comp.description or comp.footprint or '接口器件'}）"
                        f"同面 {NEAR_MIL:g}mil 内没有功能名丝印，只有位号。"
                        f"所连网络：{', '.join(nets) or '未知'}。"
                        "装配/调试时认不出接口身份，容易插错口。"),
                designators=[comp.designator],
                location={"x": comp.x, "y": comp.y},
                suggestion=(f"在接口旁补丝印「{label}」。" if label
                            else "在接口旁补功能名丝印（如 UART/USB/DC IN）。"),
                evidence={"nets": nets, "nearby_texts":
                          [t.text for _, t in nearby],
                          "suggested_label": label},
                source=_SOURCE_R1,
            ))
        if _is_power_entry(comp):
            voltage = _power_voltage(comp)
            has_voltage_mark = any(
                _VOLTAGE_NET_RE.search(t.text) for _, t in nearby)
            has_polarity_mark = any(
                t.text.strip() in ("+", "-") or "+/-" in t.text
                or "＋" in t.text for _, t in nearby)
            if not has_voltage_mark and not has_polarity_mark:
                findings.append(Finding(
                    rule_id="SPEC-R3-POWER-LABEL",
                    severity=Severity.SHOULD_FIX,
                    title=f"{comp.designator} 电源入口无电压/极性标记",
                    detail=(f"电源入口 {comp.designator} 同面 {NEAR_MIL:g}mil "
                            "内没有电压值也没有 +/- 极性丝印。"
                            + (f"由网络名读出电压约 {voltage}。"
                               if voltage else "电压未能从网络名读出。")
                            + "上电接错电压/接反极性的风险靠人记性兜底。"),
                    designators=[comp.designator],
                    location={"x": comp.x, "y": comp.y},
                    suggestion=(f"在入口旁补丝印「DC {voltage}」并标 +/- 极性。"
                                if voltage else
                                "在入口旁补电压值丝印并标 +/- 极性。"),
                    evidence={"nets": nets, "voltage": voltage,
                              "nearby_texts": [t.text for _, t in nearby]},
                    source=_SOURCE_R3,
                ))
    return findings

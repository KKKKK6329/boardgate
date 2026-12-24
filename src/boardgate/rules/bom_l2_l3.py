"""模块④ L2 库查无此组合 / L3 物理合理性表（P1，2026-12-24 落地）。

L2：对无 C 编号的通用无源器件，用官方 lib_Device.search 逐词查
（batchSearchDevices 离线不可用，探针 P7 实测），本地精确过滤
「类别+值+封装」全对上才算查到。措辞只能是「未查到」，绝不断言
不存在——搜索只返回前若干条、库也未必收全。查不到时给出库里
同值不同封装的真实器件作候选。
本模块不直接查库：search_fn 由 eda 层注入（keyword -> 候选列表），
离线/测试可喂夹具；search_fn 返回 None 或抛错 = 查不了，不下结论。

L3：离线合理性表，断网也能跑。表值取「常见上限再放宽」的口径
（宁可漏报不可误报），只提示「超出常见范围，需人工确认」：
- MLCC 容值上限：公开尺寸对照表典型值 0402≤1µF / 0603≤10µF /
  0805≤22µF / 1206≤47µF（hilelectronic SMD 电容尺寸表），但实测
  库里已有 0402 10µF（C386033），故上限放宽数倍，只抓明显离谱的
  组合（如 100µF 塞 0603）。
- 钽电容壳号容值上限：Vishay 593D / Suntan TS20 额定表
  （A 壳 47µF、B 壳 100µF、C 壳 220µF、D 壳 470µF、E 壳 680µF
  为低压端常见最大值），同样只作提示。
- 电阻封装常见功率：0402 1/16W、0603 1/10W、0805 1/8W、
  1206 1/4W（JLCPCB SMD 电阻尺寸/功率表；高功率系列可更高，
  故只查「标注功率 > 常见功率」并提示确认是否高功率料）。
- 附带窄提示：电容耐压 vs 所连电源网络名能明确读出的电压
  （12V 网络挂 6.3V 电容），不做降额仿真。
"""
from __future__ import annotations

import re
from typing import Callable, Optional

from ..core.models import Component, Finding, Severity
from ..core.values import (footprints_equal, normalize_footprint, parse_value,
                           values_equal)

# search_fn(keyword) -> 候选器件列表（dict，字段见 eda.collect_search），
# 返回 None 表示查不了（离线/限频/库未初始化），不下结论。
SearchFn = Callable[[str], Optional[list[dict]]]

_CATEGORY_BY_PREFIX = {"C": "电容", "R": "电阻", "L": "电感"}


def _category(comp: Component) -> str:
    m = re.match(r"^([A-Za-z]+)", comp.designator or "")
    prefix = (m.group(1).upper() if m else "")
    if prefix in _CATEGORY_BY_PREFIX:
        return _CATEGORY_BY_PREFIX[prefix]
    text = f"{comp.description} {comp.name}"
    for cat in ("电容", "电阻", "电感"):
        if cat in text:
            return cat
    return ""


def _candidate_footprints(cand: dict) -> list[str]:
    return [f for f in (cand.get("supplier_footprint", ""),
                        cand.get("footprint", "")) if f]


def _exact_match(comp: Component, category: str, cand: dict) -> bool:
    if values_equal(comp.value, cand.get("value", "")) is not True:
        return False
    if not any(footprints_equal(comp.footprint, f) is True
               for f in _candidate_footprints(cand)):
        return False
    cand_cats = cand.get("classification") or []
    if category and cand_cats and not any(category in c for c in cand_cats):
        return False
    return True


def check_board_l2(components: list[Component],
                   search_fn: SearchFn) -> list[Finding]:
    """无编号通用无源器件查库。同一「类别+值+封装」只查一次。"""
    findings: list[Finding] = []
    cache: dict[tuple, Optional[list[dict]]] = {}
    for comp in components:
        if not comp.add_into_bom or comp.supplier_part:
            continue  # 有编号走 L1
        category = _category(comp)
        if not category or not comp.footprint:
            continue
        if parse_value(comp.value) is None:
            continue
        key = (category, comp.value.strip().lower(),
               normalize_footprint(comp.footprint))
        if key not in cache:
            try:
                cache[key] = search_fn(comp.value.strip())
            except Exception:
                cache[key] = None
        cands = cache[key]
        if cands is None:
            continue  # 查不了不下结论
        if any(_exact_match(comp, category, c) for c in cands):
            continue
        nearest = [c for c in cands
                   if values_equal(comp.value, c.get("value", "")) is True
                   and _candidate_footprints(c)][:3]
        near_text = "；".join(
            f"{c.get('name', '')}（{c.get('supplier_part', '')}，"
            f"{_candidate_footprints(c)[0]}）" for c in nearest)
        findings.append(Finding(
            rule_id="BOM-L2-NOT-FOUND",
            severity=Severity.SHOULD_FIX,
            title=f"{comp.designator} 的值+封装组合在器件库未查到",
            detail=(f"{category} {comp.value} / 封装 {comp.footprint}，"
                    f"在官方器件库按值搜索的前 {len(cands)} 条结果里，"
                    "没有类别、值、封装三者同时对上的器件。"
                    "这不代表现实中不存在（搜索有条数上限、库未必收全），"
                    "但常见原因是复制器件改了值没改封装。"
                    + (f"库里同值的真实器件有：{near_text}。" if near_text
                       else "库里连同值器件也未查到。")),
            designators=[comp.designator],
            location={"x": comp.x, "y": comp.y},
            suggestion="确认这颗料真实存在并绑定编号，或改成库里有的值+封装组合。",
            evidence={"category": category, "value": comp.value,
                      "footprint": comp.footprint,
                      "searched": len(cands),
                      "nearest": [{"name": c.get("name", ""),
                                   "supplier_part": c.get("supplier_part", ""),
                                   "footprint": _candidate_footprints(c)[0]}
                                  for c in nearest]},
        ))
    return findings


# ---- L3 离线合理性表（口径与出处见模块 docstring）----

_MLCC_MAX_F = {"0201": 1e-6, "0402": 10e-6, "0603": 47e-6, "0805": 100e-6,
               "1206": 100e-6, "1210": 220e-6, "1812": 220e-6}
_TANT_MAX_F = {"TANT-A": 47e-6, "TANT-B": 100e-6, "TANT-C": 220e-6,
               "TANT-D": 470e-6, "TANT-E": 680e-6}
_RESISTOR_POWER_W = {"0201": 0.05, "0402": 0.0625, "0603": 0.1,
                     "0805": 0.125, "1206": 0.25, "1210": 0.25,
                     "2010": 0.5, "2512": 1.0}

_POWER_RE = re.compile(r"(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)\s*W\b"
                       r"|(\d+(?:\.\d+)?)\s*(mW|W)\b", re.IGNORECASE)
_NET_VOLTAGE_RE = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)\s*V(?![A-Za-z])",
                             re.IGNORECASE)


def _annotated_power_w(comp: Component) -> Optional[float]:
    texts = [comp.value, comp.description, comp.name,
             comp.other_property.get("Power", ""),
             comp.other_property.get("Rated Power", "")]
    for text in texts:
        m = _POWER_RE.search(text or "")
        if not m:
            continue
        if m.group(1):
            return float(m.group(1)) / float(m.group(2))
        val = float(m.group(3))
        return val / 1000 if m.group(4).lower() == "mw" else val
    return None


def check_component_l3(comp: Component) -> list[Finding]:
    findings: list[Finding] = []
    category = _category(comp)
    fp = normalize_footprint(comp.footprint)
    pv = parse_value(comp.value)

    if category == "电容" and pv is not None and pv.kind == "capacitance":
        is_tant = fp in _TANT_MAX_F or "钽" in comp.description
        table, kind_label = ((_TANT_MAX_F, "钽电容壳号") if is_tant
                             else (_MLCC_MAX_F, "MLCC 封装"))
        limit = table.get(fp)
        if limit is not None and pv.si_value > limit:
            findings.append(Finding(
                rule_id="BOM-L3-CAP-RANGE",
                severity=Severity.NOTE,
                title=f"{comp.designator} 容值超出{kind_label}常见范围，需人工确认",
                detail=(f"{comp.value} / 封装 {comp.footprint}，超出该"
                        f"{kind_label}常见容值上限约 {limit * 1e6:g}µF。"
                        "超出常见范围不等于不存在（新工艺/特殊系列可能有），"
                        "但复制改值没改封装是常见原因，请确认这颗料真实存在。"),
                designators=[comp.designator],
                location={"x": comp.x, "y": comp.y},
                suggestion="核对数据手册或绑定真实编号；确认无误可忽略本提示。",
                evidence={"value": comp.value, "footprint": comp.footprint,
                          "common_max_uf": limit * 1e6},
                source="公开尺寸/额定对照表（MLCC 尺寸表、Vishay 593D 钽电容额定表），上限已放宽",
            ))
        rated = parse_value(comp.voltage_rated)
        if rated is not None and rated.kind == "voltage":
            for pad in comp.pads:
                m = _NET_VOLTAGE_RE.search(pad.net or "")
                if m and float(m.group(1)) > rated.si_value:
                    findings.append(Finding(
                        rule_id="BOM-L3-VOLTAGE-NET",
                        severity=Severity.SHOULD_FIX,
                        title=f"{comp.designator} 耐压低于所连网络名电压",
                        detail=(f"电容耐压标注 {comp.voltage_rated}，焊盘"
                                f" {pad.number} 所连网络 {pad.net} 名字里读出"
                                f" {m.group(1)}V。网络名未必等于实际电压，"
                                "请确认实际电压与降额。"),
                        designators=[comp.designator],
                        location={"x": comp.x, "y": comp.y},
                        suggestion="换更高耐压料，或确认该网络实际电压低于耐压并留降额。",
                        evidence={"voltage_rated": comp.voltage_rated,
                                  "net": pad.net, "pad": pad.number},
                    ))
                    break

    if category == "电阻":
        annotated = _annotated_power_w(comp)
        common = _RESISTOR_POWER_W.get(fp)
        if annotated is not None and common is not None \
                and annotated > common * 1.01:
            findings.append(Finding(
                rule_id="BOM-L3-RESISTOR-POWER",
                severity=Severity.NOTE,
                title=f"{comp.designator} 标注功率超出封装常见功率，需人工确认",
                detail=(f"标注功率约 {annotated:g}W，封装 {comp.footprint} "
                        f"标准系列常见功率约 {common:g}W。高功率系列同封装"
                        "可以更高，请确认选的是高功率料且散热够。"),
                designators=[comp.designator],
                location={"x": comp.x, "y": comp.y},
                suggestion="核对数据手册功率等级；普通料请换大一号封装。",
                evidence={"annotated_w": annotated, "common_w": common,
                          "footprint": comp.footprint},
                source="JLCPCB SMD 电阻尺寸/功率对照表（标准厚膜系列）",
            ))
    return findings


def check_board_l3(components: list[Component]) -> list[Finding]:
    out: list[Finding] = []
    for comp in components:
        if comp.add_into_bom:
            out.extend(check_component_l3(comp))
    return out
